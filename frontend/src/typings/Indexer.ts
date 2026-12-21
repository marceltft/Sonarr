import Provider from './Provider';

interface Indexer extends Provider {
  enableRss: boolean;
  enableAutomaticSearch: boolean;
  enableInteractiveSearch: boolean;
  protocol: string;
  priority: number;
  exclusiveForTags: boolean;
  tags: number[];
}

export default Indexer;
